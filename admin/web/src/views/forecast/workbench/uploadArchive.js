// Keep the file payload separate so listing uploads never reads large blobs.
export async function openArchive(userId) {
  if (userId == null) throw new Error('账号尚未加载')
  const db = await new Promise((resolve, reject) => {
    const open = indexedDB.open(`forecast-uploads:${userId}`, 1)
    open.onupgradeneeded = () => {
      open.result.createObjectStore('entries', {keyPath:'id'})
      open.result.createObjectStore('files')
    }
    open.onsuccess = () => resolve(open.result)
    open.onerror = () => reject(open.error)
  })
  function run(stores, mode, fn) {
    return new Promise((resolve,reject) => {
      const tx=db.transaction(stores,mode), request=fn(tx)
      tx.oncomplete=()=>resolve(request?.result)
      tx.onabort=()=>reject(tx.error)
    })
  }
  return {
    list:()=>run(['entries'],'readonly',tx=>tx.objectStore('entries').getAll()),
    file:id=>run(['files'],'readonly',tx=>tx.objectStore('files').get(id)),
    save:(file,rows)=>run(['entries','files'],'readwrite',tx=>{
      const id=crypto.randomUUID()
      tx.objectStore('files').put(file,id)
      tx.objectStore('entries').put({id,name:file.name,rows,at:Date.now()})
    }),
    remove:id=>run(['entries','files'],'readwrite',tx=>{
      tx.objectStore('files').delete(id); tx.objectStore('entries').delete(id)
    }),
    close:()=>db.close(),
  }
}
